import * as React from 'react';
export type IconName='music'|'list'|'slides'|'sync'|'search'|'plus'|'check'|'alert'|'close'|'edit'|'text'|'media'|'settings';
export type Status='synced'|'changed'|'missing'|'live';
export interface LogoProps{/** Höhe in px; unter 32 erscheint die vereinfachte Marke. */size?:number;wordmark?:boolean;/** Einfarbig in ink. */mono?:boolean}
export interface IconProps{name:IconName;size?:number;/** Nur setzen, wenn das Icon allein steht. */label?:string}
export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement>{variant?:'primary'|'secondary'|'quiet'|'danger';icon?:IconName}
export interface TextFieldProps extends React.InputHTMLAttributes<HTMLInputElement>{label:string;hint?:string;error?:string;multiline?:boolean;mono?:boolean}
export interface TabsProps{label:string;items:{id:string;label:string}[];value:string;onChange?:(id:string)=>void}
export interface StatusBadgeProps{status:Status;children?:React.ReactNode}
export interface SectionTagProps{/** Ausgeschriebener Name, z. B. Strophe 1. */title?:string;active?:boolean;children:React.ReactNode}
export interface ServiceRowProps{time:string;kind:'song'|'text'|'media';title:string;meta?:string;sections?:string[];status?:Status;live?:boolean;selected?:boolean;onSelect?:()=>void}
export interface SlideCardProps{text:string;translation?:string;section?:string;sectionTitle?:string;live?:boolean;size?:'small'|'large';onSelect?:()=>void}
export interface ConnectionEnd{name?:string;connected:boolean;detail?:string}
export interface ConnectionBarProps{source:ConnectionEnd;target:ConnectionEnd}
export interface SidebarProps{items:{id:string;label:string;icon:IconName}[];value:string;onChange?:(id:string)=>void;footer?:React.ReactNode}
export declare const Logo:React.FC<LogoProps>,Icon:React.FC<IconProps>,Button:React.FC<ButtonProps>,TextField:React.FC<TextFieldProps>,Tabs:React.FC<TabsProps>,StatusBadge:React.FC<StatusBadgeProps>,SectionTag:React.FC<SectionTagProps>,ServiceRow:React.FC<ServiceRowProps>,SlideCard:React.FC<SlideCardProps>,ConnectionBar:React.FC<ConnectionBarProps>,Sidebar:React.FC<SidebarProps>;
